import json
import subprocess

import pytest

import deployment


def _git(*args):
    return subprocess.run(
        ["git", *map(str, args)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _write_site(web_dir, data, extra_file=None):
    web_dir.mkdir(parents=True, exist_ok=True)
    (web_dir / "index.html").write_text("<h1>Dashboard</h1>", encoding="utf-8")
    (web_dir / ".gitignore").write_text("data.json\n", encoding="utf-8")
    (web_dir / "data.json").write_text(json.dumps(data), encoding="utf-8")
    if extra_file:
        (web_dir / extra_file).write_text("old asset", encoding="utf-8")


def _repository_with_origin(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    bare_remote = tmp_path / "pages.git"
    _git("init", "--bare", bare_remote)
    _git("-C", root, "init")
    _git("-C", root, "remote", "add", "origin", bare_remote)
    return root, bare_remote


def test_deploy_site_pushes_validated_files_to_gh_pages(tmp_path):
    root, bare_remote = _repository_with_origin(tmp_path)
    web_dir = tmp_path / "web"
    data = {"scraped_at": "2027-01-01T00:00:00", "teams": []}
    _write_site(web_dir, data)

    deployment.deploy_site(web_dir, root)

    assert _git("--git-dir", bare_remote, "show", "gh-pages:index.html") == "<h1>Dashboard</h1>"
    assert json.loads(_git("--git-dir", bare_remote, "show", "gh-pages:data.json")) == data
    files = set(_git("--git-dir", bare_remote, "ls-tree", "-r", "--name-only", "gh-pages").splitlines())
    assert files == {"data.json", "index.html"}


def test_deploy_site_replaces_stale_files_and_is_repeatable(tmp_path):
    root, bare_remote = _repository_with_origin(tmp_path)
    web_dir = tmp_path / "web"
    _write_site(web_dir, {"scraped_at": "first", "teams": []}, extra_file="old.js")

    deployment.deploy_site(web_dir, root)
    deployment.deploy_site(web_dir, root)

    (web_dir / "old.js").unlink()
    _write_site(web_dir, {"scraped_at": "second", "teams": []})
    deployment.deploy_site(web_dir, root)

    files = set(_git("--git-dir", bare_remote, "ls-tree", "-r", "--name-only", "gh-pages").splitlines())
    assert files == {"data.json", "index.html"}
    assert json.loads(_git("--git-dir", bare_remote, "show", "gh-pages:data.json"))["scraped_at"] == "second"


def test_deploy_site_rejects_player_names(tmp_path):
    root, _ = _repository_with_origin(tmp_path)
    web_dir = tmp_path / "web"
    _write_site(
        web_dir,
        {"scraped_at": "2027-01-01T00:00:00", "teams": [{"players": [{"name": "Private"}]}]},
    )

    with pytest.raises(deployment.DeploymentError, match="player-name fields"):
        deployment.deploy_site(web_dir, root)


def test_deploy_site_requires_origin_remote(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git("init", root)
    web_dir = tmp_path / "web"
    _write_site(web_dir, {"scraped_at": "2027-01-01T00:00:00", "teams": []})

    with pytest.raises(deployment.DeploymentError, match="remote named origin"):
        deployment.deploy_site(web_dir, root)
