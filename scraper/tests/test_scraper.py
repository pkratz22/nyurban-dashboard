"""Entry-point orchestration, with the network layer mocked and fixture HTML."""
import json
import sys
from unittest.mock import MagicMock, Mock, patch

import scraper
from login import PortalError


def test_get_team_links_uses_portal_client():
    teams = [{"team_id": "101", "name": "Hardwood Heroes", "season_label": "Fall 2026"}]
    portal = Mock()
    portal.get_teams.return_value = teams

    assert scraper.get_team_links(portal) == teams


def test_scrape_team_uses_portal_client():
    team = {"name": "Hardwood Heroes", "team_id": "101", "season_label": "Fall 2026"}
    expected = {
        "season_label": "Fall 2026",
        "division": "Open A",
        "record": {"wins": 2, "losses": 1},
        "standings": [],
        "schedule": [],
        "box_scores": [],
        "season_totals": [],
        "division_leaders": {},
    }
    portal = Mock()
    portal.get_team_data.return_value = expected

    assert scraper.scrape_team(portal, team) == expected
    portal.get_team_data.assert_called_once_with(team)


def _run_main(tmp_path, argv, portal_error=False, **patches):
    out = tmp_path / "data.json"
    portal = MagicMock()
    portal_client_patch = patch.object(
        scraper.login_mod.PortalClient,
        "from_environment",
        side_effect=PortalError("login failed") if portal_error else None,
        return_value=portal,
    )
    with portal_client_patch, \
         patch.object(sys, "argv", ["scraper.py", *argv]), \
         patch.object(scraper.storage, "OUTPUT_FILE", str(out)), \
         patch.object(scraper, "get_team_links", return_value=patches.get("teams", [])), \
         patch.object(scraper, "scrape_team", side_effect=patches.get("seasons", [])):
        result = scraper.main()
    return result, out


def test_main_filters_groups_and_anonymizes(tmp_path):
    seasons = [
        {"team_name": "Alpha", "season_label": "Fall 2026", "division": "Open A",
         "box_scores": [{"players": [{"name": "Private", "total": 11}]}]},
        {"team_name": "Alpha", "season_label": "Fall 2026", "division": "Open B",
         "season_totals": [{"player_name": "Private", "fg": 4}]},
        {"team_name": "Alpha", "season_label": "Winter 2026", "division": "Open C"},
    ]
    exit_code, out = _run_main(
        tmp_path, ["--season", "Fall 2026"],
        teams=[{"team_id": str(i)} for i in range(3)], seasons=seasons,
    )
    result = json.loads(out.read_text())["teams"][0]["seasons"]
    assert exit_code == 0
    assert [s["season_label"] for s in result] == ["Fall 2026 · Open A", "Fall 2026 · Open B"]
    assert result[0]["box_scores"][0]["players"] == [{"total": 11}]
    assert result[1]["season_totals"] == [{"fg": 4}]


def test_main_writes_nothing_when_login_fails(tmp_path):
    result, out = _run_main(tmp_path, [], portal_error=True)
    assert result == 1
    assert not out.exists()


def test_main_writes_nothing_when_no_season_matches(tmp_path):
    result, out = _run_main(tmp_path, ["--season", "Fall 2026"], teams=[{"team_id": "1"}],
                            seasons=[{"season_label": "Winter 2026"}])
    assert result == 1
    assert not out.exists()


def test_main_deploys_only_when_requested(tmp_path):
    season = {
        "team_name": "Alpha",
        "season_label": "Fall 2026",
        "team_id": "1",
        "division": "Open",
        "schedule": [],
    }
    portal = MagicMock()
    portal_client_patch = patch.object(
        scraper.login_mod.PortalClient,
        "from_environment",
        return_value=portal,
    )
    with portal_client_patch, \
         patch.object(sys, "argv", ["scraper.py", "--deploy"]), \
         patch.object(scraper.storage, "OUTPUT_FILE", str(tmp_path / "web" / "data.json")), \
         patch.object(scraper, "get_team_links", return_value=[{"team_id": "1"}]), \
         patch.object(scraper, "scrape_team", return_value=season), \
         patch.object(scraper.deployment, "deploy_site") as deploy:
        assert scraper.main() == 0

    deploy.assert_called_once_with()
