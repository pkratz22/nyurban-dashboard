"""
NYUrban Basketball Scraper — entry point.

Logs in through NYUrban's browser UI, reads each team season, and writes an
anonymized web/data.json. See login.py (browser + portal API), parsing.py
(portal data -> dashboard records), and storage.py (grouping + output).
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime

from dotenv import load_dotenv

import deployment
import login as login_mod
import storage

load_dotenv()


def get_team_links(portal: login_mod.PortalClient) -> list[dict]:
    print("Step 2: Fetching team list...")
    teams = portal.get_teams()
    print(f"  Found {len(teams)} team season(s)")
    return teams


def scrape_team(portal: login_mod.PortalClient, team: dict) -> dict:
    print(f"Step 3: Scraping '{team['name']}'...")
    data = portal.get_team_data(team)

    print(f"  ✓ Season: {data['season_label']}  Division: {data['division']}")
    print(f"  ✓ Record: {data['record']['wins']}-{data['record']['losses']}")
    print(f"  ✓ Standings: {len(data['standings'])} teams")
    print(f"  ✓ Schedule: {len(data['schedule'])} games")
    print(f"  ✓ Box scores: {len(data['box_scores'])} games")
    print(f"  ✓ Season totals: {len(data['season_totals'])} players")
    print(f"  ✓ Leader categories: {list(data['division_leaders'].keys())}")
    return data


def _parse_args():
    parser = argparse.ArgumentParser(description="Scrape NYUrban stats and write JSON for a season or all seasons.")
    parser.add_argument("--season", default=os.environ.get("NYURBAN_SEASON"), help="Only include seasons matching this label, e.g. 'Fall 2026'.")
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Fail fast when no person can complete NYUrban's required reCAPTCHA.",
    )
    parser.add_argument(
        "--deploy",
        action="store_true",
        help="After a successful scrape, publish web/ to origin/gh-pages.",
    )
    return parser.parse_args()


def _scrape_seasons(
    portal: login_mod.PortalClient,
    teams: list[dict],
    season_filter: str | None,
) -> list[dict]:
    seasons = []
    for team in teams:
        team_data = scrape_team(portal, team)
        if season_filter and not storage.season_matches_filter(
            team_data.get("season_label", ""), season_filter
        ):
            continue
        seasons.append(team_data)
    return seasons


def main():
    args = _parse_args()
    try:
        with login_mod.PortalClient.from_environment(headless=args.headless) as portal:
            teams = get_team_links(portal)
            if not teams:
                print("No teams found.")
                return 1

            seasons = _scrape_seasons(portal, teams, args.season)
            if args.season and not seasons:
                print(f"No seasons matched '{args.season}'.")
                return 1

            output = storage.anonymize_output({
                "teams": storage.group_seasons_by_team(seasons),
                "scraped_at": datetime.now().isoformat(),
            })
            path = storage.write_output(output)
            print(f"\n✓ Done! Data saved to {path}")
        if args.deploy:
            deployment.deploy_site()
            print("✓ Dashboard published to origin/gh-pages")
    except login_mod.PortalError as exc:
        print(f"Scraper failed: {exc}")
        return 1
    except deployment.DeploymentError as exc:
        print(f"Deployment failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
