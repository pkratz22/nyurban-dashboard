from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

import login


def _client_for_login(payload):
    client = login.PortalClient("test-user", "test-password")
    client._context = Mock()
    client._page = Mock()
    response = Mock(ok=True, status=200)
    response.json.return_value = payload
    client._page.wait_for_event.return_value = response
    return client, response


def _api_response(payload, status=200):
    response = Mock(ok=(200 <= status < 300), status=status, headers={})
    response.json.return_value = payload
    return response


def test_from_environment_requires_both_credentials(monkeypatch):
    monkeypatch.delenv("NYURBAN_USERNAME", raising=False)
    monkeypatch.delenv("NYURBAN_PASSWORD", raising=False)

    with pytest.raises(login.PortalError, match="must be set"):
        login.PortalClient.from_environment()


def test_authenticate_waits_for_user_to_complete_login_form():
    client, response = _client_for_login({"status": "Success"})
    labels = [Mock(), Mock()]
    client._page.get_by_label.side_effect = labels

    with patch.object(client, "_get_result") as get_result:
        client._authenticate()

    client._page.goto.assert_called_once_with(login.LOGIN_URL, wait_until="domcontentloaded")
    assert client._page.get_by_label.call_args_list == [
        call("Username:"),
        call("Password:"),
    ]
    assert labels[0].fill.call_args == call("test-user")
    assert labels[1].fill.call_args == call("test-password")
    client._page.wait_for_event.assert_called_once()
    predicate = client._page.wait_for_event.call_args.kwargs["predicate"]
    assert predicate(SimpleNamespace(url=login.LOGIN_API_URL))
    get_result.assert_called_once_with("verifyAuth", require_result=False)


def test_headless_mode_fails_before_launching_browser():
    client = login.PortalClient("u", "p", headless=True)

    with patch.object(login, "sync_playwright") as start:
        with pytest.raises(login.PortalError, match="interactive reCAPTCHA"):
            client.__enter__()

    start.assert_not_called()


def test_authenticate_reports_password_reset_without_echoing_email():
    client, _ = _client_for_login({
        "status": "Error",
        "passwordResetFor": "private@example.com",
    })

    with pytest.raises(login.PortalError, match="password reset") as error:
        client._authenticate()

    assert "private@example.com" not in str(error.value)


def test_authenticate_rejects_failed_login():
    client, _ = _client_for_login({"status": "Error", "message": "private response"})

    with pytest.raises(login.PortalError, match="reCAPTCHA"):
        client._authenticate()


def test_get_result_retries_rate_limit_then_returns_result():
    client = login.PortalClient("u", "p")
    client._context = Mock()
    success = _api_response({"status": "Success", "result": [{"TeamID": 101}]})
    rate_limited = Mock(status=429, headers={"retry-after": "7"})
    client._context.request.get.side_effect = [rate_limited, success]

    with patch.object(login.time, "sleep") as sleep:
        assert client._get_result(login.TEAM_LIST_ENDPOINT) == [{"TeamID": 101}]

    assert client._context.request.get.call_args_list == [
        call(f"{login.API_URL}/{login.TEAM_LIST_ENDPOINT}", timeout=60_000),
    ] * 2
    sleep.assert_called_once_with(7)


def test_get_result_does_not_expose_api_error_body():
    client = login.PortalClient("u", "p")
    client._context = Mock()
    client._context.request.get.return_value = _api_response(
        {"status": "Error", "message": "private response"}
    )

    with pytest.raises(login.PortalError, match="rejected") as error:
        client._get_result(login.TEAM_LIST_ENDPOINT)

    assert "private response" not in str(error.value)


def test_verify_auth_accepts_success_without_result():
    client = login.PortalClient("u", "p")
    client._context = Mock()
    client._context.request.get.return_value = _api_response({"status": "Success"})

    assert client._get_result("verifyAuth", require_result=False) is None


def test_data_endpoint_requires_result():
    client = login.PortalClient("u", "p")
    client._context = Mock()
    client._context.request.get.return_value = _api_response({"status": "Success"})

    with pytest.raises(login.PortalError, match="missing its result"):
        client._get_result(login.TEAM_LIST_ENDPOINT)
