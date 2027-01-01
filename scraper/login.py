"""Browser authentication and authenticated API access for nyurban.com."""

from __future__ import annotations

import os
import time
from contextlib import ExitStack
from urllib.parse import quote

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

import parsing

BASE_URL = "https://www.nyurban.com"
LOGIN_URL = f"{BASE_URL}/login"
API_URL = f"{BASE_URL}/API/portal"
LOGIN_API_URL = f"{API_URL}/login"
TEAM_LIST_ENDPOINT = "league/getTeamsList"
TEAM_DETAILS_ENDPOINT = "league/getTeamDetails"

RETRY_DELAYS = (5, 15, 30, 60)


class PortalError(RuntimeError):
    """A safe, user-facing portal login or API error."""


class PortalClient:
    def __init__(self, username: str, password: str, headless: bool = False):
        self.username = username
        self.password = password
        self.headless = headless
        self._stack: ExitStack | None = None
        self._context = None
        self._page = None

    @classmethod
    def from_environment(cls, headless: bool = False) -> PortalClient:
        username = os.environ.get("NYURBAN_USERNAME", "").strip()
        password = os.environ.get("NYURBAN_PASSWORD", "")
        if not username or not password:
            raise PortalError("NYURBAN_USERNAME and NYURBAN_PASSWORD must be set.")
        return cls(username, password, headless=headless)

    def __enter__(self) -> PortalClient:
        if self.headless:
            raise PortalError(
                "NYUrban requires an interactive reCAPTCHA. Run the scraper locally without "
                "--headless."
            )
        with ExitStack() as stack:
            playwright = stack.enter_context(sync_playwright())
            browser = playwright.chromium.launch(headless=self.headless)
            stack.callback(browser.close)
            self._context = browser.new_context()
            self._page = self._context.new_page()
            self._authenticate()
            self._stack = stack.pop_all()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def get_teams(self) -> list[dict]:
        result = self._get_result(TEAM_LIST_ENDPOINT)
        try:
            return parsing.parse_portal_team_list(result)
        except ValueError as exc:
            raise PortalError(f"NYUrban returned an invalid team list: {exc}") from exc

    def get_team_data(self, team: dict) -> dict:
        team_id = str(team["team_id"])
        endpoint = f"{TEAM_DETAILS_ENDPOINT}/{quote(team_id, safe='')}"
        result = self._get_result(endpoint)
        try:
            return parsing.parse_portal_team_details(result, team)
        except ValueError as exc:
            raise PortalError(f"NYUrban returned invalid team data: {exc}") from exc

    def _authenticate(self) -> None:
        page = self._page
        if page is None:
            raise RuntimeError("Portal browser has not been started.")

        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            page.get_by_label("Username:").fill(self.username)
            page.get_by_label("Password:").fill(self.password)
            print("  Complete the reCAPTCHA and click Continue in the browser window.")
            response = page.wait_for_event(
                "response",
                predicate=lambda response: response.url == LOGIN_API_URL,
                timeout=300_000,
            )
        except PlaywrightTimeoutError as exc:
            raise PortalError(
                "Timed out waiting for the interactive reCAPTCHA and login response."
            ) from exc

        if not response.ok:
            raise PortalError(f"NYUrban login request failed with HTTP {response.status}.")
        try:
            result = response.json()
        except ValueError as exc:
            raise PortalError("NYUrban login returned an invalid response.") from exc
        if not isinstance(result, dict):
            raise PortalError("NYUrban login returned an invalid response.")
        if result.get("passwordResetFor"):
            raise PortalError(
                "NYUrban requires a password reset; complete it on the website and update "
                "NYURBAN_PASSWORD."
            )
        if result.get("unverified"):
            raise PortalError("NYUrban account email verification is required.")
        if result.get("status") != "Success":
            raise PortalError("NYUrban rejected login. Check credentials and reCAPTCHA.")

        self._get_result("verifyAuth", require_result=False)

    def _get_result(self, endpoint: str, require_result: bool = True):
        if self._context is None:
            raise RuntimeError("Portal browser session is not active.")

        url = f"{API_URL}/{endpoint}"
        response = None
        for attempt in range(len(RETRY_DELAYS) + 1):
            response = self._context.request.get(url, timeout=60_000)
            if response.status == 429 and attempt < len(RETRY_DELAYS):
                retry_after = response.headers.get("retry-after")
                try:
                    delay = int(retry_after)
                except (TypeError, ValueError):
                    delay = RETRY_DELAYS[attempt]
                print(f"  ⚠ 429 Too Many Requests — waiting {delay}s (attempt {attempt + 1})")
                time.sleep(delay)
                continue
            if response.status >= 500 and attempt < len(RETRY_DELAYS):
                delay = RETRY_DELAYS[attempt]
                print(f"  ⚠ {response.status} server error — waiting {delay}s (attempt {attempt + 1})")
                time.sleep(delay)
                continue
            break

        if response is None:
            raise RuntimeError("Portal API request did not run.")
        if not response.ok:
            raise PortalError(
                f"NYUrban API request to {endpoint} failed with HTTP {response.status}."
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise PortalError(f"NYUrban API request to {endpoint} returned invalid JSON.") from exc
        if not isinstance(payload, dict) or payload.get("status") != "Success":
            raise PortalError(f"NYUrban API rejected the request to {endpoint}.")
        if require_result and "result" not in payload:
            raise PortalError(f"NYUrban API response for {endpoint} is missing its result.")
        return payload.get("result")
