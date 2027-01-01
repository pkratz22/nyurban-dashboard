"""Publish the generated web directory to the GitHub Pages branch."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

PAGES_BRANCH = "gh-pages"
PRIVATE_KEYS = {"name", "player", "player_name"}


class DeploymentError(RuntimeError):
    """A safe, user-facing deployment error."""


def _run_git(args: list[str], cwd: Path) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise DeploymentError("Git is required to deploy the dashboard.") from exc
    except subprocess.CalledProcessError as exc:
        command = args[0]
        if command == "push":
            raise DeploymentError(
                "Git could not push to gh-pages. Check the origin remote and your GitHub "
                "write access."
            ) from exc
        raise DeploymentError(
            f"Git {command} failed with exit code {exc.returncode}."
        ) from exc
    return result.stdout.strip()


def _contains_private_name_key(value) -> bool:
    if isinstance(value, dict):
        return any(
            key.lower() in PRIVATE_KEYS or _contains_private_name_key(child)
            for key, child in value.items()
        )
    if isinstance(value, list):
        return any(_contains_private_name_key(child) for child in value)
    return False


def _validate_web_directory(web_dir: Path) -> None:
    index_file = web_dir / "index.html"
    data_file = web_dir / "data.json"
    if not index_file.is_file():
        raise DeploymentError(f"Cannot deploy: {index_file} does not exist.")
    if not data_file.is_file():
        raise DeploymentError(f"Cannot deploy: {data_file} does not exist.")

    try:
        data = json.loads(data_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DeploymentError("Cannot deploy: web/data.json is not valid JSON.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("teams"), list):
        raise DeploymentError("Cannot deploy: web/data.json has an invalid dashboard format.")
    if _contains_private_name_key(data):
        raise DeploymentError(
            "Cannot deploy: web/data.json contains player-name fields. Run the scraper again."
        )


def deploy_site(
    web_dir: Path | None = None,
    repository_root: Path | None = None,
) -> None:
    """Push the validated dashboard files to origin/gh-pages."""
    scraper_dir = Path(__file__).resolve().parent
    root = (repository_root or scraper_dir.parent).resolve()
    web = (web_dir or root / "web").resolve()
    _validate_web_directory(web)

    remotes = _run_git(["remote"], root).splitlines()
    if "origin" not in remotes:
        raise DeploymentError("Cannot deploy: configure a Git remote named origin.")
    remote_url = _run_git(["remote", "get-url", "origin"], root)
    remote_parts = urlsplit(remote_url)
    if remote_parts.username or remote_parts.password:
        raise DeploymentError(
            "The origin URL contains embedded credentials. Remove them and use Git's "
            "credential manager instead."
        )

    with tempfile.TemporaryDirectory(prefix="nyurban-pages-") as temp_dir:
        publish_dir = Path(temp_dir)
        shutil.copytree(
            web,
            publish_dir,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(".git", ".gitignore"),
        )

        _run_git(["init"], publish_dir)
        _run_git(["config", "user.name", "NYUrban Dashboard local deploy"], publish_dir)
        _run_git(
            ["config", "user.email", "local-deploy@nyurban-dashboard.invalid"],
            publish_dir,
        )
        _run_git(["add", "--all", "--force"], publish_dir)
        _run_git(["commit", "-m", "Deploy dashboard data"], publish_dir)
        _run_git(["remote", "add", "origin", remote_url], publish_dir)
        _run_git(
            ["push", "--force", "origin", f"HEAD:{PAGES_BRANCH}"],
            publish_dir,
        )
