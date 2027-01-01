# NYUrban Basketball Dashboard

![Dashboard screenshot](docs/dashboard.png)

*Screenshot rendered from the sample test fixtures (fictional teams), not real league data.*

## What it does

Logs in to [nyurban.com](https://www.nyurban.com) through its browser login, reads team data from the authenticated portal, and writes a static dashboard showing:

- Team name, division, record
- Game schedule & results
- Player scoring stats and per-game box scores
- Division standings, including derived points-per-game, point differential, strength of schedule (SOS) and SRS
- Division leaders

Player names are stripped from the published data; jersey numbers remain.

## Architecture

```
 nyurban.com
     │  Playwright login + authenticated portal requests
     ▼
┌─────────────────────────── scraper/ ───────────────────────────┐
│ scraper.py   entry point: orchestrates the steps below         │
│   ├─ login.py     browser login, reCAPTCHA, portal requests    │
│   ├─ parsing.py   portal data → dashboard records (pure)      │
│   └─ storage.py   season filter/grouping, anonymize, write JSON│
└────────────────────────────────┬───────────────────────────────┘
                                 ▼
                          web/data.json   (git-ignored build artifact)
                                 ▼
                  web/index.html  (static page, fetches data.json)
```

`parsing.py` never touches the network, which keeps the portal-to-dashboard mapping testable against saved fixtures. The browser handles NYUrban's login and reCAPTCHA. The scraper reads team data from the authenticated browser context.

## Setup & run locally

```bash
cd scraper
pip install -r requirements.txt
python -m playwright install chromium
cp .env.example .env        # then fill in NYURBAN_USERNAME / NYURBAN_PASSWORD
python scraper.py --deploy # opens a browser; complete reCAPTCHA and click Continue
python scraper.py --season "Fall 2026" --deploy
cd ../web && python serve.py   # http://localhost:8080
```

`--deploy` publishes the new data to `origin/gh-pages` only after a successful scrape. It replaces that branch's current site files, matching the existing Actions deployment. Configure `origin` for this repository and sign in to GitHub through your Git credential manager before you run the command. Without `--deploy`, the scraper only updates local `web/data.json`.

## Tests

```bash
pip install -r scraper/requirements.txt pytest
python -m pytest scraper/tests
```

Parser tests use saved HTML and portal JSON fixtures in [scraper/tests/fixtures/](scraper/tests/fixtures/); tests never contact NYUrban. The [Tests workflow](.github/workflows/test.yml) runs them on every pull request.

To test a new portal response, remove personal data from a sample JSON response, save it in `fixtures/`, and add a test in `test_parsing.py`.

## Deployment status

NYUrban now requires a person to complete reCAPTCHA during login. The scraper supports that browser flow locally, so the scheduled GitHub Actions deployment is paused. You can start the workflow manually, but its headless preflight exits without deploying. To publish a local scrape, run `python scraper.py --deploy`.

Complete any required NYUrban password reset before you run the scraper. A non-interactive authentication method is needed before scheduled scraping can resume.

`data.json` is never committed to `main`. The page requests it with a cache-busting query string, so visitors see the latest scrape on reload.
