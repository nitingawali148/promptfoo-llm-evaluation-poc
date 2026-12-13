"""A deliberately imperfect login service implementing APP-REQ-101.

APP-REQ-101: Users log in with a registered email and password. After 5 consecutive
failed attempts the account is locked for 15 minutes. Passwords are 8-64 characters.
Users can reset a forgotten password via an emailed link that expires after 30 minutes.

The implementation contains real defects so that the pytest suite in
``sample_sut/tests`` produces genuine failures for the Test Execution Analysis and
Defect Analysis agents. Do not "fix" them - they are the test subject.
"""

from __future__ import annotations

import re
import smtplib
import time
from dataclasses import dataclass, field
from typing import Callable

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_FAILED_ATTEMPTS = 5
LOCK_SECONDS = 15 * 60
PASSWORD_MIN = 8
PASSWORD_MAX = 64
GENERIC_ERROR = "Invalid email or password"


@dataclass
class Account:
    email: str
    password: str
    failed_attempts: int = 0
    locked_until: float = 0.0


@dataclass
class LoginService:
    accounts: dict[str, Account] = field(default_factory=dict)
    clock: Callable[[], float] = time.time
    smtp_host: str = "localhost"
    smtp_port: int = 2525

    def register(self, email: str, password: str) -> None:
        if not self.valid_password(password):
            raise ValueError("password must be 8 to 64 characters")
        self.accounts[email.lower()] = Account(email.lower(), password)

    @staticmethod
    def valid_password(password: str) -> bool:
        # DEFECT (boundary): upper bound is off by one, 65 characters are accepted.
        return PASSWORD_MIN <= len(password) <= PASSWORD_MAX + 1

    def login(self, email: str, password: str) -> dict:
        if not email or not EMAIL_RE.match(email):
            return {"success": False, "message": "Please enter a valid email address"}
        if not password:
            return {"success": False, "message": "Please enter your password"}
        account = self.accounts.get(email.lower())
        if account is None:
            return {"success": False, "message": GENERIC_ERROR}
        now = self.clock()
        if account.locked_until > now:
            return {"success": False, "message": "Account locked. Try again later"}
        if account.password != password:
            account.failed_attempts += 1
            # DEFECT (security): lock only after the 6th failure (> instead of >=).
            if account.failed_attempts > MAX_FAILED_ATTEMPTS:
                account.locked_until = now + LOCK_SECONDS
            # DEFECT (security/usability): message reveals that the email exists.
            return {"success": False, "message": "Invalid password"}
        account.failed_attempts = 0
        return {"success": True, "message": "Welcome"}

    def request_password_reset(self, email: str) -> bool:
        if email.lower() not in self.accounts:
            return True  # do not reveal whether the account exists
        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=3) as smtp:
            smtp.sendmail("noreply@example.com", [email], "Subject: Password reset\n\nLink valid for 30 minutes")
        return True
