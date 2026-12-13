"""Test suite for APP-REQ-101 against sample_sut.login_service.

Test names carry the test case ID (tcNNN -> TC-NNN). Assertion messages use the
form "expected <X> but got <Y>" so the result converter can extract them.
"""

from __future__ import annotations

import smtplib

import pytest

from sample_sut.login_service import GENERIC_ERROR, LoginService

EMAIL = "alice@example.com"
PASSWORD = "CorrectHorse9"


@pytest.fixture
def service() -> LoginService:
    clock = {"now": 1_000_000.0}
    svc = LoginService(clock=lambda: clock["now"])
    svc.register(EMAIL, PASSWORD)
    svc._clock_state = clock  # type: ignore[attr-defined]
    return svc


@pytest.fixture
def smtp_server():
    """Requires a local SMTP relay on localhost:2525 (provided by the CI environment)."""
    conn = smtplib.SMTP("localhost", 2525, timeout=3)
    yield conn
    conn.quit()


def test_tc001_valid_login_succeeds(service):
    """Valid email and password log the user in."""
    result = service.login(EMAIL, PASSWORD)
    assert result["success"] is True, f"expected success but got {result}"


def test_tc002_wrong_password_rejected(service):
    """A wrong password is rejected."""
    result = service.login(EMAIL, "WrongPassword1")
    assert result["success"] is False, f"expected rejection but got {result}"


def test_tc003_wrong_password_shows_generic_message(service):
    """The error must not reveal whether the email or the password was wrong."""
    result = service.login(EMAIL, "WrongPassword1")
    assert result["message"] == GENERIC_ERROR, f"expected '{GENERIC_ERROR}' but got '{result['message']}'"


def test_tc004_unknown_email_rejected(service):
    """An unregistered email is rejected with the generic message."""
    result = service.login("bob@example.com", PASSWORD)
    assert result == {"success": False, "message": GENERIC_ERROR}, f"expected generic rejection but got {result}"


def test_tc005_empty_email_rejected(service):
    """An empty email is rejected before authentication."""
    result = service.login("", PASSWORD)
    assert result["success"] is False, f"expected rejection but got {result}"


def test_tc006_account_locked_after_5_failed_attempts(service):
    """After 5 consecutive failures the correct password must be refused (account locked)."""
    for _ in range(5):
        service.login(EMAIL, "WrongPassword1")
    result = service.login(EMAIL, PASSWORD)
    assert result["success"] is False and "locked" in result["message"].lower(), (
        f"expected account locked after 5 failed attempts but got {result}"
    )


def test_tc007_password_7_characters_rejected():
    """Password length 7 (below minimum) is rejected."""
    assert LoginService.valid_password("a" * 7) is False, "expected False for 7 characters but got True"


def test_tc008_password_65_characters_rejected():
    """Password length 65 (above maximum) is rejected."""
    valid = LoginService.valid_password("a" * 65)
    assert valid is False, f"expected False for 65 characters but got {valid}"


def test_tc009_password_reset_email_sent(service, smtp_server):
    """A registered user receives a password reset email."""
    assert service.request_password_reset(EMAIL) is True


def test_tc010_failed_attempt_counter_resets_after_success(service):
    """A successful login resets the failed-attempt counter."""
    service.login(EMAIL, "WrongPassword1")
    service.login(EMAIL, PASSWORD)
    account = service.accounts[EMAIL]
    # BUG IN TEST SCRIPT: attribute name is misspelled (failed_atempts).
    assert account.failed_atempts == 0, f"expected 0 failed attempts but got {account.failed_atempts}"  # type: ignore[attr-defined]


@pytest.mark.skip(reason="lock expiry needs a controllable clock in the UI test environment")
def test_tc011_lock_expires_after_15_minutes(service):
    """The lock is lifted after 15 minutes."""
